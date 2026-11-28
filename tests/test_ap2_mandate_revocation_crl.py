import unittest
from ap2_mandate_revocation_crl import MandateRevocationLedger


class TestAp2MandateRevocationCrl(unittest.TestCase):
    def test_revocation_freeze_and_rolling_window(self):
        l = MandateRevocationLedger(signing_secret=b"sec", window_seconds=100.0)
        l.set_user_cap("u1", 5000)
        l.set_merchant_cap("u1", "m_a", 3000)
        self.assertTrue(l.authorize_spend("md1", "u1", "m_a", 2500, now=10.0).allowed)
        # Exceeds merchant cap of 3000
        self.assertFalse(l.authorize_spend("md1", "u1", "m_a", 1000, now=20.0).allowed)
        # Other merchant OK up to daily cap 5000
        self.assertTrue(l.authorize_spend("md2", "u1", "m_b", 2000, now=30.0).allowed)
        # After window expires, spend resets
        self.assertTrue(l.authorize_spend("md2", "u1", "m_b", 4000, now=200.0).allowed)

        l.revoke_mandate("md2")
        self.assertFalse(l.authorize_spend("md2", "u1", "m_b", 100, now=201.0).allowed)

        l.freeze_user("u1")
        self.assertFalse(l.authorize_spend("md3", "u1", "m_b", 100, now=202.0).allowed)
        snap = l.export_signed_crl()
        self.assertTrue(l.verify_signed_crl(snap))


if __name__ == "__main__":
    unittest.main()
