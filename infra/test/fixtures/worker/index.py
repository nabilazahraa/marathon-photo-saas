"""Synthetic asset for CDK wiring assertions; no application processing."""


def handler(event, context):
    raise RuntimeError("SYNTHETIC_ASSET_ONLY")
