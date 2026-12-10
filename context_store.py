"""Versioned, thread-safe in-memory store for the four context scopes plus conversation state.

Rules (challenge-testing-brief.md §2.1, examples/api-call-examples.md 1.5/1.6):
  * a context is identified by (scope, context_id);
  * a push with version <= stored version is rejected as stale (HTTP 409);
  * a higher version replaces the stored one atomically.
"""
from __future__ import annotations

import copy
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

log = logging.getLogger("vera.store")

SCOPES = ("category", "merchant", "customer", "trigger")

# Field inside each payload that carries the object's own id (used as a lookup alias).
_ID_FIELD = {"category": "slug", "merchant": "merchant_id", "customer": "customer_id", "trigger": "id"}


@dataclass
class StoredContext:
    version: int
    payload: dict
    stored_at: str


@dataclass
class PushResult:
    accepted: bool
    status: int
    body: dict


@dataclass
class MerchantState:
    opted_out: bool = False
    wait_until: Optional[datetime] = None
    last_inbound_at: Optional[datetime] = None
    auto_reply_count: int = 0
    inbound_texts: dict = field(default_factory=dict)  # normalised text -> count


@dataclass
class ConversationState:
    conversation_id: str
    merchant_id: Optional[str]
    customer_id: Optional[str]
    trigger_id: Optional[str]
    kind: Optional[str]
    send_as: str = "vera"
    status: str = "active"  # active | waiting | ended
    stage: str = "pitch"  # pitch | action_offered | confirmed | closed
    sent_bodies: list = field(default_factory=list)
    turns: list = field(default_factory=list)
    started_at: Optional[datetime] = None
    last_inbound_at: Optional[datetime] = None
    hostile_seen: bool = False
    auto_reply_seen: int = 0


class ContextStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.reset()

    # ------------------------------------------------------------------ admin
    def reset(self) -> None:
        with getattr(self, "_lock", threading.RLock()):
            self._ctx: dict[str, dict[str, StoredContext]] = {s: {} for s in SCOPES}
            self._alias: dict[str, dict[str, str]] = {s: {} for s in SCOPES}
            self.conversations: dict[str, ConversationState] = {}
            self.merchant_state: dict[str, MerchantState] = {}
            self.customer_opt_out: set[str] = set()
            self.sent_suppression_keys: dict[str, str] = {}  # key -> conversation_id

    # ------------------------------------------------------------- contexts
    def push(self, scope: str, context_id: str, version: int, payload: dict) -> PushResult:
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        with self._lock:
            cur = self._ctx[scope].get(context_id)
            if cur is not None and version <= cur.version:
                log.info("stale push scope=%s id=%s v=%s current=%s", scope, context_id, version, cur.version)
                return PushResult(False, 409, {"accepted": False, "reason": "stale_version",
                                               "current_version": cur.version})
            # Deep copy so later mutation of the caller's dict cannot leak into stored state.
            self._ctx[scope][context_id] = StoredContext(version, copy.deepcopy(payload), now)
            own_id = payload.get(_ID_FIELD[scope])
            if isinstance(own_id, str) and own_id and own_id != context_id:
                self._alias[scope][own_id] = context_id
            log.info("stored scope=%s id=%s v=%s", scope, context_id, version)
            return PushResult(True, 200, {"accepted": True, "ack_id": f"ack_{context_id}_v{version}",
                                          "stored_at": now})

    def get(self, scope: str, context_id: Optional[str]) -> Optional[dict]:
        """Latest payload for (scope, id). Falls back to the payload's own id field as an alias."""
        if not context_id:
            return None
        with self._lock:
            item = self._ctx[scope].get(context_id)
            if item is None:
                real = self._alias[scope].get(context_id)
                item = self._ctx[scope].get(real) if real else None
            return copy.deepcopy(item.payload) if item else None

    def version(self, scope: str, context_id: str) -> Optional[int]:
        with self._lock:
            item = self._ctx[scope].get(context_id)
            return item.version if item else None

    def counts(self) -> dict[str, int]:
        with self._lock:
            return {s: len(self._ctx[s]) for s in SCOPES}

    def ids(self, scope: str) -> list[str]:
        with self._lock:
            return list(self._ctx[scope].keys())

    # ------------------------------------------------------- conversation state
    def merchant(self, merchant_id: str) -> MerchantState:
        with self._lock:
            return self.merchant_state.setdefault(merchant_id or "_unknown", MerchantState())

    def conversation(self, conversation_id: str) -> Optional[ConversationState]:
        with self._lock:
            return self.conversations.get(conversation_id)

    def add_conversation(self, conv: ConversationState) -> None:
        with self._lock:
            self.conversations[conv.conversation_id] = conv

    def latest_conversation_for(self, merchant_id: str) -> Optional[ConversationState]:
        with self._lock:
            convs = [c for c in self.conversations.values() if c.merchant_id == merchant_id and c.customer_id is None]
            return convs[-1] if convs else None


STORE = ContextStore()
