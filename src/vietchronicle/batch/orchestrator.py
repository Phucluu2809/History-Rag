"""Bounded two-mode orchestrator with a future model-adapter boundary."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from vietchronicle.batch import ids
from vietchronicle.batch.io import sha256_file
from vietchronicle.batch.models import BatchPacket
from vietchronicle.batch.paths import WorkflowPaths
from vietchronicle.batch.progress import render_progress
from vietchronicle.batch.preparation import (
    PyPdf2PageTextReader,
    PageTextReader,
    RunMetadata,
    initialize_workflow,
    prepare_claimed_batch,
)
from vietchronicle.batch.state import BatchStatus, PipelineState
from vietchronicle.batch.validation import (
    CommitResult,
    validate_and_commit,
    validate_completed_batch_artifacts,
)


class OrchestratorMode(StrEnum):
    """Supported bounded orchestration modes."""

    PREPARE_ONLY = "prepare-only"
    VALIDATE_AND_COMMIT = "validate-and-commit"


class ModelAdapter(Protocol):
    """Future optional adapter contract; this milestone has no implementation."""

    @property
    def name(self) -> str:
        """Return adapter name/version for provenance."""

    def produce_output(self, packet: BatchPacket, destination: Path) -> None:
        """Produce one staged BatchOutput without changing workflow state."""


@dataclass(frozen=True, slots=True)
class LoopOptions:
    """Finite run bounds shared by both internal orchestration modes."""

    start_page: int
    end_page: int
    batch_size: int = 5
    max_batches: int = 1
    resume: bool = False
    stop_on_review: bool = False
    dry_run: bool = False
    worker_id: str = "codex-worker"
    context_before: int = 1
    context_after: int = 1

    def validate(self) -> None:
        """Reject unbounded or non-five-page workflow options."""

        if self.start_page < 1 or self.end_page < self.start_page:
            raise ValueError("invalid start/end page range")
        if self.batch_size != 5:
            raise ValueError("persistent workflow batch_size must be exactly 5")
        if (self.end_page - self.start_page + 1) % self.batch_size != 0:
            raise ValueError("bounded range must contain complete five-page batches")
        if self.max_batches < 1:
            raise ValueError("max_batches must be >= 1")
        if not self.worker_id.strip():
            raise ValueError("worker_id must not be empty")
        if len(self.worker_id.strip()) > 200:
            raise ValueError("worker_id must not exceed 200 characters")
        if self.context_before != 1 or self.context_after != 1:
            raise ValueError(
                "persistent workflow requires exactly one context page on each side"
            )


@dataclass(frozen=True, slots=True)
class OrchestratorResult:
    """One bounded orchestrator action/result."""

    mode: OrchestratorMode
    run_id: str
    batch_id: str | None
    status: str
    message: str
    packet_path: Path | None = None
    output_path: Path | None = None
    checkpoint_advanced: bool = False


def run_orchestrator(
    paths: WorkflowPaths,
    mode: OrchestratorMode,
    options: LoopOptions,
) -> OrchestratorResult:
    """Execute at most one logical worker iteration and then stop."""

    options.validate()
    if options.dry_run:
        return dry_run_result(paths, mode, options)
    state, metadata, reader = initialize_workflow(
        paths,
        start_page=options.start_page,
        end_page=options.end_page,
        batch_size=options.batch_size,
    )
    if mode == OrchestratorMode.PREPARE_ONLY:
        return _prepare_one(paths, state, metadata, reader, options)
    if mode == OrchestratorMode.VALIDATE_AND_COMMIT:
        return _validate_one(paths, state, metadata, options)
    raise ValueError(f"unsupported orchestrator mode: {mode}")


def dry_run_result(
    paths: WorkflowPaths,
    mode: OrchestratorMode,
    options: LoopOptions,
) -> OrchestratorResult:
    """Plan one deterministic action without creating directories or state."""

    reader = PyPdf2PageTextReader(paths.source_pdf)
    if options.end_page > reader.page_count:
        raise ValueError("dry-run end page exceeds PDF page count")
    source_hash = sha256_file(paths.source_pdf)
    logical_document_id = ids.document_id()
    version_id = ids.document_version_id(logical_document_id, source_hash)
    current_run_id = ids.run_id(
        version_id,
        options.start_page,
        options.end_page,
        options.batch_size,
        "1.0.0",
    )
    first_end = options.start_page + options.batch_size - 1
    current_batch_id = ids.batch_id(options.start_page, first_end)
    if paths.database.is_file():
        state = PipelineState(paths.database)
        packet_path = state.preview_packet_path(
            current_run_id,
            options.start_page,
            first_end,
        )
        output_path = state.preview_output_path(
            current_run_id,
            options.start_page,
            first_end,
        )
    else:
        packet_path = paths.packet_path(options.start_page, first_end)
        output_path = paths.output_path(options.start_page, first_end)
    return OrchestratorResult(
        mode=mode,
        run_id=current_run_id,
        batch_id=current_batch_id,
        status="DRY_RUN",
        message=(
            f"would {mode} {current_batch_id}; no claim, file write, transition, "
            "or checkpoint was performed"
        ),
        packet_path=packet_path,
        output_path=output_path,
    )


def _prepare_one(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
    reader: PyPdf2PageTextReader,
    options: LoopOptions,
) -> OrchestratorResult:
    """Claim and prepare one batch, or report an existing in-flight claim."""

    batches = state.list_batches(metadata.run_id)
    inflight = next(
        (
            batch
            for batch in batches
            if BatchStatus(batch["status"])
            in {
                BatchStatus.CLAIMED,
                BatchStatus.PROCESSING,
                BatchStatus.EXTRACTED,
                BatchStatus.VALIDATED,
                BatchStatus.REVIEW_REQUIRED,
                BatchStatus.FAILED_RETRYABLE,
            }
        ),
        None,
    )
    if inflight is not None:
        current_status = BatchStatus(inflight["status"])
        if current_status == BatchStatus.REVIEW_REQUIRED and options.stop_on_review:
            render_progress(paths, run_id=metadata.run_id)
            return OrchestratorResult(
                mode=OrchestratorMode.PREPARE_ONLY,
                run_id=metadata.run_id,
                batch_id=inflight["batch_id"],
                status=BatchStatus.REVIEW_REQUIRED,
                message="stopped on unresolved review as requested",
                packet_path=state.expected_packet_path(
                    metadata.run_id,
                    str(inflight["batch_id"]),
                ),
            )
        if current_status in {
            BatchStatus.FAILED_RETRYABLE,
            BatchStatus.REVIEW_REQUIRED,
        } and options.resume:
            state.reset_for_resume(
                metadata.run_id,
                inflight["batch_id"],
                worker_id=options.worker_id,
            )
            claim = state.claim_next_batch(metadata.run_id, options.worker_id)
            if claim is None:
                raise RuntimeError("retryable batch was requeued but could not be claimed")
            packet = _prepare_with_failure_handling(
                paths,
                state,
                metadata,
                reader,
                claim,
                context_before_count=options.context_before,
                context_after_count=options.context_after,
            )
            return OrchestratorResult(
                mode=OrchestratorMode.PREPARE_ONLY,
                run_id=metadata.run_id,
                batch_id=packet.batch_id,
                status=BatchStatus.PROCESSING,
                message="requeued resolved/retryable work and prepared the same batch",
                packet_path=state.expected_packet_path(
                    metadata.run_id,
                    packet.batch_id,
                ),
            )
        if current_status == BatchStatus.CLAIMED and options.resume:
            packet = _prepare_with_failure_handling(
                paths,
                state,
                metadata,
                reader,
                inflight,
                context_before_count=options.context_before,
                context_after_count=options.context_after,
            )
            return OrchestratorResult(
                mode=OrchestratorMode.PREPARE_ONLY,
                run_id=metadata.run_id,
                batch_id=packet.batch_id,
                status=BatchStatus.PROCESSING,
                message="resumed original claim and prepared packet; waiting for Codex output",
                packet_path=state.expected_packet_path(
                    metadata.run_id,
                    packet.batch_id,
                ),
            )
        return OrchestratorResult(
            mode=OrchestratorMode.PREPARE_ONLY,
            run_id=metadata.run_id,
            batch_id=inflight["batch_id"],
            status=current_status,
            message="existing batch requires completion/review/retry; no second claim made",
            packet_path=(
                None
                if inflight["packet_path"] is None
                else state.expected_packet_path(
                    metadata.run_id,
                    str(inflight["batch_id"]),
                )
            ),
        )
    claim = state.claim_next_batch(metadata.run_id, options.worker_id)
    if claim is None:
        return OrchestratorResult(
            mode=OrchestratorMode.PREPARE_ONLY,
            run_id=metadata.run_id,
            batch_id=None,
            status="NO_PENDING_BATCH",
            message="no eligible PENDING batch; completed batches were not reclaimed",
        )
    packet = _prepare_with_failure_handling(
        paths,
        state,
        metadata,
        reader,
        claim,
        context_before_count=options.context_before,
        context_after_count=options.context_after,
    )
    return OrchestratorResult(
        mode=OrchestratorMode.PREPARE_ONLY,
        run_id=metadata.run_id,
        batch_id=packet.batch_id,
        status=BatchStatus.PROCESSING,
        message="claimed and prepared one batch; waiting for Codex staged output",
        packet_path=state.expected_packet_path(
            metadata.run_id,
            packet.batch_id,
        ),
    )


def _validate_one(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
    options: LoopOptions,
) -> OrchestratorResult:
    """Validate and commit one staged in-flight batch using its original claim."""

    batches = state.list_batches(metadata.run_id)
    candidate = next(
        (
            batch
            for batch in batches
            if BatchStatus(batch["status"])
            in {
                BatchStatus.PROCESSING,
                BatchStatus.EXTRACTED,
                BatchStatus.VALIDATED,
            }
        ),
        None,
    )
    if candidate is None:
        blocker = next(
            (
                batch
                for batch in batches
                if BatchStatus(batch["status"])
                in {
                    BatchStatus.CLAIMED,
                    BatchStatus.REVIEW_REQUIRED,
                    BatchStatus.FAILED_RETRYABLE,
                    BatchStatus.FAILED_TERMINAL,
                    BatchStatus.PENDING,
                }
            ),
            None,
        )
        if blocker is not None:
            blocker_status = BatchStatus(blocker["status"])
            render_progress(paths, run_id=metadata.run_id)
            return OrchestratorResult(
                mode=OrchestratorMode.VALIDATE_AND_COMMIT,
                run_id=metadata.run_id,
                batch_id=blocker["batch_id"],
                status=blocker_status,
                message=(
                    "current batch is not staged for validation; resolve/retry/prepare "
                    "this batch before considering prior completions"
                ),
                packet_path=(
                    None
                    if blocker["packet_path"] is None
                    else state.expected_packet_path(
                        metadata.run_id,
                        str(blocker["batch_id"]),
                    )
                ),
            )
        completed = next(
            (
                batch
                for batch in reversed(batches)
                if BatchStatus(batch["status"]) == BatchStatus.COMPLETED
            ),
            None,
        )
        if completed is not None:
            output_path = validate_completed_batch_artifacts(
                paths,
                state,
                run_id=metadata.run_id,
                batch_id=completed["batch_id"],
            )
            render_progress(paths, run_id=metadata.run_id)
            return OrchestratorResult(
                mode=OrchestratorMode.VALIDATE_AND_COMMIT,
                run_id=metadata.run_id,
                batch_id=completed["batch_id"],
                status=BatchStatus.COMPLETED,
                message="batch already completed; idempotent no-op",
                output_path=output_path,
            )
        return OrchestratorResult(
            mode=OrchestratorMode.VALIDATE_AND_COMMIT,
            run_id=metadata.run_id,
            batch_id=None,
            status="NO_STAGED_BATCH",
            message="no PROCESSING/EXTRACTED/VALIDATED batch is awaiting commit",
        )
    try:
        result: CommitResult = validate_and_commit(
            paths,
            state,
            run_id=metadata.run_id,
            batch_id=candidate["batch_id"],
            worker_id=candidate["claimed_by"],
            claim_token=candidate["claim_token"],
        )
    except Exception:
        render_progress(paths, run_id=metadata.run_id)
        raise
    render_progress(paths, run_id=metadata.run_id)
    return OrchestratorResult(
        mode=OrchestratorMode.VALIDATE_AND_COMMIT,
        run_id=metadata.run_id,
        batch_id=result.batch_id,
        status=result.status,
        message=result.message,
        output_path=result.output_path,
        checkpoint_advanced=result.checkpoint_advanced,
    )


def _prepare_with_failure_handling(
    paths: WorkflowPaths,
    state: PipelineState,
    metadata: RunMetadata,
    reader: PageTextReader,
    claim: sqlite3.Row,
    *,
    context_before_count: int,
    context_after_count: int,
) -> BatchPacket:
    """Prepare one owned claim and render any persisted preparation failure."""

    try:
        return prepare_claimed_batch(
            paths,
            state,
            metadata,
            reader,
            batch_id=claim["batch_id"],
            worker_id=claim["claimed_by"],
            claim_token=claim["claim_token"],
            context_before_count=context_before_count,
            context_after_count=context_after_count,
        )
    except Exception as exc:
        current = state.get_batch(metadata.run_id, claim["batch_id"])
        if BatchStatus(current["status"]) in {
            BatchStatus.CLAIMED,
            BatchStatus.PROCESSING,
            BatchStatus.EXTRACTED,
            BatchStatus.VALIDATED,
        }:
            state.mark_failed(
                metadata.run_id,
                claim["batch_id"],
                retryable=True,
                error=str(exc),
                worker_id=claim["claimed_by"],
                claim_token=claim["claim_token"],
            )
        render_progress(paths, run_id=metadata.run_id)
        raise
