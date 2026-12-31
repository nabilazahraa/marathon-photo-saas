"""P6-063 additive contract: the public help message route, from the runtime model."""

import runpy
from pathlib import Path

import yaml
from fastapi import FastAPI

from marathon_api.routers import support

HERE = Path(__file__).resolve().parent


def build():
    helper = runpy.run_path(str(HERE / "update_p3_006_contract.py"))
    document = yaml.safe_load(
        (HERE / "marathon_photo_openapi_v0_40.yaml").read_text(encoding="utf-8")
    )
    document["info"]["version"] = "0.41.0"
    document["info"]["description"] += (
        " P6-063 adds the public help message form: one route that emails a visitor's message "
        "to the fotosho help address and stores nothing."
    )
    app = FastAPI()
    app.include_router(support.router)
    live = helper["oas30"](app.openapi())
    document["components"]["schemas"]["SupportMessageRequest"] = live["components"]["schemas"][
        "SupportMessageRequest"
    ]
    document["paths"]["/support/messages"] = {
        "post": {
            "x-runtime-status": "implemented",
            "tags": ["Support"],
            "summary": "Send a help message to fotosho",
            "operationId": "sendSupportMessage",
            "description": (
                "No sign-in. Requires the configured web Origin. The recipient is fixed on the "
                "server, the given email is used only as the reply address, and nothing is "
                "stored. Limits: per source, per email and for all senders together (429). "
                "The source is resolved as for sign-in codes. 503 when the email could not be "
                "sent or no email sender is configured."
            ),
            "security": [],
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/SupportMessageRequest"}
                    }
                },
            },
            "responses": {
                "204": {"description": "The message was handed to the email provider."},
                "403": {"$ref": "#/components/responses/Forbidden"},
                "422": {"$ref": "#/components/responses/Unprocessable"},
                "429": {"$ref": "#/components/responses/RateLimited"},
                "503": {"$ref": "#/components/responses/FeatureUnavailable"},
            },
        }
    }
    if not any(tag["name"] == "Support" for tag in document.get("tags", [])):
        document.setdefault("tags", []).append({"name": "Support"})
    return document


if __name__ == "__main__":
    (HERE / "marathon_photo_openapi_v0_41.yaml").write_text(
        yaml.safe_dump(build(), sort_keys=False, allow_unicode=True, width=100), encoding="utf-8"
    )
