#!/usr/bin/env python3
"""Build or refresh the local search index for allowlisted git checkouts."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from indexer import build_index, save_index, stub_embed
from ollama_client import OllamaClient, OllamaError
from paths import DEFAULT_EMBED_MODEL, INDEX_FILE, ROOTS_PATH
from roots import RootsError, load_roots


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Index tracked files in roots.json (git ls-files; gitignored paths stay out)."
    )
    parser.add_argument(
        "--roots",
        default=str(ROOTS_PATH),
        help="Path to roots.json (default: ./roots.json)",
    )
    parser.add_argument(
        "--output",
        default=str(INDEX_FILE),
        help="Where to write the index JSON",
    )
    parser.add_argument(
        "--stub-embeddings",
        action="store_true",
        help="Use a local stub vector instead of Ollama nomic-embed-text (for tests)",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        roots = load_roots(Path(args.roots))
    except RootsError as exc:
        print(exc, file=sys.stderr)
        return 1

    if args.stub_embeddings:
        embed_fn = stub_embed
        embed_model = "stub"
    else:
        client = OllamaClient(embed_model=DEFAULT_EMBED_MODEL)
        try:
            embed_fn = client.embed
            # Probe once so a missing model fails before a long walk.
            embed_fn("ping")
        except OllamaError as exc:
            print(exc, file=sys.stderr)
            print(
                "Pull the embed model: ollama pull {0}".format(DEFAULT_EMBED_MODEL),
                file=sys.stderr,
            )
            return 1
        embed_model = DEFAULT_EMBED_MODEL

    index = build_index(roots, embed_fn, embed_model)
    dest = save_index(index, Path(args.output))
    n = len(index.get("chunks") or [])
    print(
        "Indexed {0} chunk(s) from {1} root(s) -> {2}".format(
            n, len(roots), dest
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
