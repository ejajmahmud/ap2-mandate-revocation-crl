"""CLI for AP2 Mandate Revocation CRL."""
import argparse
import json
from .core import MandateRevocationLedger


def main():
    parser = argparse.ArgumentParser(description="Simulate AP2 mandate CRL and spend caps")
    parser.add_argument("--cap", type=int, default=5000, help="Daily cap in cents")
    args = parser.parse_args()

    ledger = MandateRevocationLedger()
    ledger.set_user_cap("u1", args.cap)
    r1 = ledger.authorize_spend("m1", "u1", "store-x", 2000, now=100.0)
    ledger.revoke_mandate("m1")
    snap = ledger.export_signed_crl()
    print(json.dumps({"first_charge": r1.allowed, "epoch": snap["crl"]["epoch"], "verified": ledger.verify_signed_crl(snap)}, indent=2))


if __name__ == "__main__":
    main()
