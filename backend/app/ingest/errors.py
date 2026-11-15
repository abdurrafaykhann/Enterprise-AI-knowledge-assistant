class IngestError(Exception):
    """A typed, user-presentable failure. `retryable` False means retrying cannot help."""

    code = "ingest_error"
    retryable = False

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class UnsupportedFileType(IngestError):
    code = "unsupported_type"


class FileTooLarge(IngestError):
    code = "file_too_large"


class EmptyFile(IngestError):
    code = "empty_file"


class CorruptFile(IngestError):
    code = "corrupt_file"


class EncryptedFile(IngestError):
    code = "encrypted_file"


class NoExtractableText(IngestError):
    code = "no_text"  # e.g. a scanned PDF; OCR is out of scope for v1


class TransientError(IngestError):
    code = "transient_error"
    retryable = True
