"""Start the local Provider Lab. Environment loading is explicit to this tool."""

import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    from dotenv import load_dotenv

    if args.env_file.is_file():
        load_dotenv(args.env_file, override=False)
    import uvicorn

    uvicorn.run("examples.playground.app:app", host="127.0.0.1", port=args.port, log_level="info")


if __name__ == "__main__":
    main()
