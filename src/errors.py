from fastapi import HTTPException


class CustomException(Exception):
    """
    This is the base class for all custom exceptions in this file
    """
    pass


class EmbeddingServiceError(HTTPException, CustomException):
    def __init__(self, detail: str = "Embedding generation failed.", status_code: int = 502):
        super().__init__(status_code=status_code, detail=detail)