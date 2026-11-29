"""Postgres -> vector sync for the phase 6 record search (patient records and the doctor directory).

    python -m app.record_sync                  sync both collections (run it after deploy and then on a schedule, e.g. every few minutes)
    python -m app.record_sync --patient 42     sync only this patient's records
    python -m app.record_sync --records        records only
    python -m app.record_sync --doctors        doctor directory only
    python -m app.record_sync --check          show what is stored, change nothing (does not load the model)

Run from medical-assistant/backend. Vectors for anything deleted, hidden or no longer ready are removed. Even before the next run, every search hit is
re-read from the database, so a stale vector can never show a record the patient may not see. Logs hold counts only.
"""
import argparse
import logging
import sys

from app.hospital_connector import HospitalConnector
from app.rag import vector_store
from app.rag.records_store import RecordIndex, sync_doctors, sync_records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patient", type=int, help="sync one patient's records only")
    parser.add_argument("--records", action="store_true")
    parser.add_argument("--doctors", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--model-path", help="local folder with a downloaded copy of the model")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    connector = HospitalConnector()
    if not connector.configured:
        print("No hospital database is configured (HOSPITAL_DATABASE_URL).", file=sys.stderr)
        return 2
    client = vector_store.open_client(vector_store.chroma_path())
    do_records = args.records or not args.doctors
    do_doctors = (args.doctors or not args.records) and args.patient is None

    if args.check:
        from app.rag.records_store import DOCTORS_COLLECTION, RECORDS_COLLECTION
        print(f"{RECORDS_COLLECTION}: {client.get_or_create_collection(RECORDS_COLLECTION, embedding_function=None).count()} vectors")
        print(f"{DOCTORS_COLLECTION}: {client.get_or_create_collection(DOCTORS_COLLECTION, embedding_function=None).count()} vectors")
        return 0

    from app.rag.embedder import E5Embedder
    embedder = E5Embedder(model_path=args.model_path, allow_download=False)
    try:
        embedder.ensure_loaded()
    except Exception as error:
        print(f"FAILED to load the embedding model: {type(error).__name__}. Run `python -m app.rag.index` once first (see RAG_SETUP.md).", file=sys.stderr)
        return 2
    index = RecordIndex(client, embedder)
    if do_records:
        print("records:", sync_records(connector, index, args.patient))
    if do_doctors:
        print("doctors:", sync_doctors(connector, index))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
