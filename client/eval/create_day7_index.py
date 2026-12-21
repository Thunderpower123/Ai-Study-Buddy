"""C1: verify or explicitly create the new 1536-dim serverless dotproduct index.

Run from client/: venv\\Scripts\\python -m eval.create_day7_index --name NAME
Add --create only after approving Pinecone resource creation. This script never
deletes or changes an existing index, and never prints API keys.
"""
import argparse

from pinecone import Pinecone, ServerlessSpec

from config.settings import settings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True, help="New Day 7 index name")
    parser.add_argument("--create", action="store_true", help="Create when absent")
    parser.add_argument("--cloud", default="aws")
    parser.add_argument("--region", default="us-east-1")
    args = parser.parse_args()

    pc = Pinecone(api_key=settings.PINECONE_API_KEY)
    if args.name not in pc.list_indexes().names():
        if not args.create:
            raise SystemExit(f"Index {args.name} is absent; rerun with --create if approved")
        pc.create_index(
            name=args.name, dimension=1536, metric="dotproduct",
            spec=ServerlessSpec(cloud=args.cloud, region=args.region),
        )
    description = pc.describe_index(args.name)
    if description.dimension != 1536 or description.metric != "dotproduct":
        raise SystemExit("Index exists but dimension or metric does not match Day 7")
    if not description.spec.serverless:
        raise SystemExit("Index exists but is not serverless")
    print(f"Verified {args.name}: serverless, 1536 dimensions, dotproduct")


if __name__ == "__main__":
    main()
