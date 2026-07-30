"""Canonical entity and literal entity-mention contracts."""

from vietchronicle.batch.models import EntityMention
from vietchronicle.knowledge.contracts import Entity, EntityAlias, ResolutionStatus

__all__ = ["Entity", "EntityAlias", "EntityMention", "ResolutionStatus"]
