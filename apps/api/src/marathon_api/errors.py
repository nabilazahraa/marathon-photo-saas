from fastapi import HTTPException


def denied(status: int = 403) -> HTTPException:
    return HTTPException(status_code=status, detail="Request denied")


def unavailable() -> HTTPException:
    return HTTPException(status_code=503, detail="Feature unavailable")
