"""P6-054 additive contract: photos a bought package still covers, from the runtime model."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import entitlements

HERE = Path(__file__).resolve().parent


def build():
    helper = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    document = yaml.safe_load((HERE / "marathon_photo_openapi_v0_39.yaml").read_text())
    document["info"]["version"] = "0.40.0"
    document["info"]["description"] += (
        " P6-054 keeps a paid photo downloadable until the gallery closes, unless it is refunded, "
        "deleted, taken down or its match is rejected, and adds packagePhotoIds to the "
        "participant entitlements for photos a bought package covers while the gallery hides them."
    )
    app = FastAPI()
    app.include_router(entitlements.router)
    live = helper["oas30"](app.openapi())
    document["components"]["schemas"]["EntitlementList"] = live["components"]["schemas"][
        "EntitlementList"
    ]
    return document


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_40.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
