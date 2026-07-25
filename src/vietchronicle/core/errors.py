"""Domain exceptions."""


class VietChronicleError(Exception):
    """Base project error."""


class ConfigurationError(VietChronicleError):
    """Invalid/missing config."""


class PipelineError(VietChronicleError):
    """Pipeline orchestration failure."""


class ValidationError(VietChronicleError):
    """Data/schema validation failure."""


class ProvenanceError(VietChronicleError):
    """Claim/evidence cannot trace to SourceSpan."""


class RetrievalError(VietChronicleError):
    """Retriever/index failure."""


class InsufficientEvidenceError(VietChronicleError):
    """Evidence not enough for answer."""


class CoverageError(VietChronicleError):
    """List-query coverage unresolved/incomplete."""


class VerificationError(VietChronicleError):
    """Claim verification failure."""


class AbstentionRequired(VietChronicleError):
    """Core answer unsupported; must abstain."""