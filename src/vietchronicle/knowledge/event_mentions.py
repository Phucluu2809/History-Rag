"""Source-grounded event-mention contract."""

from vietchronicle.batch.models import EventMention as BatchEventMention
from vietchronicle.knowledge.contracts import ClassifiedEventMention, MentionRole

EventMention = ClassifiedEventMention

__all__ = ["BatchEventMention", "ClassifiedEventMention", "EventMention", "MentionRole"]
