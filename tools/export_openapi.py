"""Write the API's OpenAPI document to web/src/api/openapi.json.

The TypeScript types in web/src/api/schema.d.ts are generated from that file
(see tools/gen-types.sh). An API test fails if the committed copy is stale.
"""

from __future__ import annotations

import json
from pathlib import Path

from fluxlab_api.main import create_app

OUT = Path(__file__).resolve().parents[1] / "web" / "src" / "api" / "openapi.json"


def main() -> None:
    doc = create_app(serve_web=False).openapi()
    OUT.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
