"""Show what the REAL vector retrieval returns, and calibrate the confidence threshold.

    python -m app.rag.probe                         built-in English / Urdu / Roman Urdu / non-medical probe set
    python -m app.rag.probe "my chest feels tight"  your own queries

It always runs strict vector retrieval (RAG_REQUIRE_VECTOR=1), so it can never silently show keyword-fallback numbers.
Run `python -m app.rag.index` first.

Why calibrate: recommend.py treats a score of 0.3 or more as "confident". e5 cosine similarities are bunched high, so retrieve.py
rescales them with RAG_SCORE_FLOOR / RAG_SCORE_CEIL. The defaults are a guess; this command measures the real separation between
medical and non-medical text and prints the two values to set.
"""
import os
import sys

os.environ["RAG_REQUIRE_VECTOR"] = "1"

from app.rag import retrieve as r  # noqa: E402  (after the env var, so strictness is guaranteed)

IN_DOMAIN = [
    ("English", "chest pain"), ("English", "I have had a fever for three days and my throat hurts"), ("English", "my skin is itchy with a red rash"),
    ("English", "my child has a high fever"), ("English", "burning when I urinate"),
    ("Urdu", "سینے میں درد"), ("Urdu", "مجھے تین دن سے بخار ہے اور گلے میں درد ہے"), ("Urdu", "جلد پر خارش اور دانے"), ("Urdu", "میرے بچے کو تیز بخار ہے"),
    ("Roman Urdu", "seene mein dard"), ("Roman Urdu", "Mujhe teen din se bukhar hai aur gale mein dard hai"), ("Roman Urdu", "jild par kharish aur daane"), ("Roman Urdu", "mere bachay ko tez bukhar hai"),
]
OUT_OF_DOMAIN = [
    ("English", "what are the hospital visiting hours"), ("English", "hello how are you"), ("English", "the weather is nice today"),
    ("Urdu", "آج موسم بہت اچھا ہے"), ("Roman Urdu", "aaj mausam bohat acha hai"), ("Roman Urdu", "parking kahan hai"),
]


def top(query: str, k: int = 3) -> list[dict]:
    return r.retrieve(query, k)


def main(argv: list[str]) -> int:
    if argv:
        for query in argv:
            print(f"\n{query!r}")
            for hit in top(query):
                print(f"   cosine={hit['raw_score']:.3f}  score={hit['score']:.2f}  {hit['entry']['condition']} ({hit['entry']['specialty']})")
        return 0

    print(f"Current calibration: floor={os.environ.get('RAG_SCORE_FLOOR', '0.80 (default)')}  ceil={os.environ.get('RAG_SCORE_CEIL', '0.92 (default)')}  confident-at=0.30\n")
    inside, outside = [], []
    for label, group, bucket in (("IN-DOMAIN (medical)", IN_DOMAIN, inside), ("OUT-OF-DOMAIN (not medical)", OUT_OF_DOMAIN, outside)):
        print(label)
        for language, query in group:
            hit = top(query, 1)[0]
            bucket.append(hit["raw_score"])
            print(f"   {language:10} cosine={hit['raw_score']:.3f} score={hit['score']:.2f}  {query[:44]!r:48} -> {hit['entry']['condition']}")
        print()
    low_in, high_out = min(inside), max(outside)
    print(f"Lowest in-domain top cosine: {low_in:.3f}   Highest out-of-domain top cosine: {high_out:.3f}")
    if low_in <= high_out:
        print("WARNING: no clean gap between medical and non-medical queries; a single threshold will misclassify some. Review the rows above.")
    ceil = float(os.environ.get("RAG_SCORE_CEIL", 0.92))
    midpoint = (low_in + high_out) / 2
    floor = (midpoint - 0.3 * ceil) / 0.7  # chosen so the midpoint of the gap maps to exactly 0.30
    print(f"\nSuggested settings (midpoint of the gap maps to 0.30):\n   RAG_SCORE_FLOOR={floor:.3f}\n   RAG_SCORE_CEIL={ceil:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
