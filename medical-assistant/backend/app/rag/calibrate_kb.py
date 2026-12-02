"""Phase 5 calibration (run on the owner's machine with the real model): `python -m app.rag.calibrate_kb`.

For each canonical English symptom the server may embed (query_understanding.CANONICAL_SYMPTOMS) it prints the best two topics, their cosine and the margin,
and whether the best topic's title contains one of the expected words. It then suggests MEDICAL_KB_MIN_SIMILARITY (just under the lowest correct top-1) and
MEDICAL_KB_MIN_MARGIN (just under the lowest correct margin) and shows how many WRONG top-1 answers each setting would still let through.
It never changes a setting and never judges rows with no expectation. The expectations are my reading of the MedlinePlus titles: check the printed rows.
"""
from __future__ import annotations

from app.query_understanding import CANONICAL_SYMPTOMS
from app.rag import medlineplus_store, vector_store
from app.rag.embedder import E5Embedder

EXPECT = {
    "headache": ["headache", "migraine"], "fever": ["fever"], "cough": ["cough"], "sore throat": ["sore throat", "strep", "throat"],
    "runny nose or cold": ["cold", "nose", "allerg"], "stomach pain": ["abdominal", "stomach"], "nausea or vomiting": ["nausea", "vomit"],
    "diarrhoea": ["diarrhea"], "chest pain": ["chest pain"], "shortness of breath": ["breath", "dyspnea"], "dizziness": ["dizz", "vertigo"],
    "weakness or tiredness": ["fatigue", "weak"], "back pain": ["back pain"], "joint pain": ["joint", "arthritis"], "body ache": ["muscle", "pain"],
    "ear pain": ["ear"], "eye problem": ["eye"], "toothache": ["tooth", "dental", "toothache"], "rash or itching": ["rash", "itch"],
    "thirst or frequent urination": ["diabetes", "urin", "thirst"], "burning urine": ["urinary", "bladder"], "loss of appetite": ["appetite"],
    "constipation": ["constipation"], "swelling": ["swell", "edema"], "acidity": ["heartburn", "reflux", "gerd", "acid"],
}


def main() -> int:
    embedder = E5Embedder()
    collection = vector_store.open_client(vector_store.chroma_path()).get_collection(medlineplus_store.COLLECTION, embedding_function=None)
    names = sorted(CANONICAL_SYMPTOMS)
    vectors = embedder.embed_queries(names)
    right, wrong = [], []
    print(f"{'symptom':32} {'top-1 topic':34} {'sim':>6} {'top-2 topic':28} {'margin':>6}  ok")
    for name, vector in zip(names, vectors):
        top = medlineplus_store.search_topics(collection, vector, k=2)
        first, second = top[0], (top[1] if len(top) > 1 else None)
        margin = first["similarity"] - second["similarity"] if second else first["similarity"]
        words = EXPECT.get(name)
        ok = None if not words else any(w in first["title"].lower() for w in words)
        (right if ok else wrong if ok is False else []).append((name, first["similarity"], margin))
        print(f"{name:32} {first['title'][:34]:34} {first['similarity']:6.3f} {(second['title'][:28] if second else '-'):28} {margin:6.3f}  {'?' if ok is None else 'yes' if ok else 'NO'}")
    if right:
        floor, margin = min(r[1] for r in right), min(r[2] for r in right)
        print(f"\ncorrect: {len(right)}  wrong: {len(wrong)}")
        print(f"suggested MEDICAL_KB_MIN_SIMILARITY <= {floor - 0.005:.3f}  (lets through {sum(1 for w in wrong if w[1] >= floor - 0.005)} wrong top-1)")
        print(f"suggested MEDICAL_KB_MIN_MARGIN     <= {max(margin - 0.002, 0):.3f}  (lets through {sum(1 for w in wrong if w[2] >= margin - 0.002)} wrong top-1)")
        print("Wrong rows above are the cases the floor / margin must reject: if a wrong row scores higher than a correct one, no cut-off separates them: report it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
