"""Real-time mandate CRL, user kill-switch, and rolling 24h spend-cap ledger for AP2."""
import hashlib
import hmac
import json
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Set, Tuple


@dataclass
class AuthorizationResult:
    allowed: bool
    mandate_id: str
    remaining_cents: int
    reason: str


class MandateRevocationLedger:
    """Manages AP2 mandate revocations, user-level freezes, and rolling spend windows."""

    def __init__(self, signing_secret: bytes = b"default-crl-secret", window_seconds: float = 86400.0):
        self.signing_secret = signing_secret
        self.window_seconds = window_seconds
        self._revoked_mandates: Dict[str, str] = {}
        self._frozen_users: Set[str] = set()
        self._user_daily_caps: Dict[str, int] = {}
        self._merchant_caps: Dict[Tuple[str, str], int] = {}
        self._spends: Dict[str, List[Tuple[float, str, int]]] = defaultdict(list)
        self.epoch: int = 1

    def set_user_cap(self, user_id: str, daily_limit_cents: int) -> None:
        if daily_limit_cents < 0:
            raise ValueError("daily_limit_cents must be non-negative")
        self._user_daily_caps[user_id] = daily_limit_cents

    def set_merchant_cap(self, user_id: str, merchant_id: str, daily_limit_cents: int) -> None:
        if daily_limit_cents < 0:
            raise ValueError("daily_limit_cents must be non-negative")
        self._merchant_caps[(user_id, merchant_id)] = daily_limit_cents

    def revoke_mandate(self, mandate_id: str, reason: str = "user_revoked") -> None:
        self._revoked_mandates[mandate_id] = reason
        self.epoch += 1

    def freeze_user(self, user_id: str) -> None:
        self._frozen_users.add(user_id)
        self.epoch += 1

    def unfreeze_user(self, user_id: str) -> None:
        self._frozen_users.discard(user_id)
        self.epoch += 1

    def _prune_window(self, user_id: str, current: float) -> None:
        cutoff = current - self.window_seconds
        self._spends[user_id] = [(ts, m, amt) for ts, m, amt in self._spends[user_id] if ts >= cutoff]

    def authorize_spend(
        self,
        mandate_id: str,
        user_id: str,
        merchant_id: str,
        amount_cents: int,
        now: Optional[float] = None,
    ) -> AuthorizationResult:
        if amount_cents <= 0:
            return AuthorizationResult(False, mandate_id, 0, "Amount must be positive")
        if user_id in self._frozen_users:
            return AuthorizationResult(False, mandate_id, 0, "User agent commerce frozen")
        if mandate_id in self._revoked_mandates:
            return AuthorizationResult(False, mandate_id, 0, f"Mandate revoked: {self._revoked_mandates[mandate_id]}")

        current = time.time() if now is None else now
        self._prune_window(user_id, current)
        used_total = sum(amt for _, _, amt in self._spends[user_id])
        user_cap = self._user_daily_caps.get(user_id)
        if user_cap is not None and used_total + amount_cents > user_cap:
            return AuthorizationResult(False, mandate_id, max(0, user_cap - used_total), "Daily user cap exceeded")

        m_cap = self._merchant_caps.get((user_id, merchant_id))
        if m_cap is not None:
            used_merchant = sum(amt for _, m, amt in self._spends[user_id] if m == merchant_id)
            if used_merchant + amount_cents > m_cap:
                return AuthorizationResult(False, mandate_id, max(0, m_cap - used_merchant), "Merchant cap exceeded")

        self._spends[user_id].append((current, merchant_id, amount_cents))
        rem = (user_cap - (used_total + amount_cents)) if user_cap is not None else -1
        return AuthorizationResult(True, mandate_id, rem, "Authorized")

    def export_signed_crl(self) -> Dict[str, object]:
        body = {
            "epoch": self.epoch,
            "revoked_mandates": sorted(self._revoked_mandates.keys()),
            "frozen_users": sorted(self._frozen_users),
        }
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        sig = hmac.new(self.signing_secret, canonical, hashlib.sha256).hexdigest()
        return {"crl": body, "signature": sig}

    def verify_signed_crl(self, snapshot: Dict[str, object]) -> bool:
        body = snapshot.get("crl")
        sig = str(snapshot.get("signature", ""))
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        expected = hmac.new(self.signing_secret, canonical, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, sig)
