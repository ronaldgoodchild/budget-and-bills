import sqlite3
import unittest

import reconcile


class ReconcileTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE bills (id INTEGER PRIMARY KEY, name, merchant_key, type,
                                amount, next_due_date, frequency, due_day, active);
            CREATE TABLE transactions (id INTEGER PRIMARY KEY, merchant_key,
                                       description, amount, date, status);
            CREATE TABLE bill_payments (bill_id, due_date, paid_date, amount, status,
                                        matched_transaction_id, prior_next_due_date,
                                        prior_amount, auto_matched);
            CREATE TABLE dismissed_matches (bill_id, transaction_id);
            INSERT INTO bills VALUES (1, 'Example plan', 'EXAMPLE PLAN#1', 'expense',
                                      100, '2025-01-31', 'monthly', 31, 1);
        """)

    def charge(self, amount=-100, date="2025-01-31", status="Posted", key="EXAMPLE PLAN"):
        return self.db.execute(
            "INSERT INTO transactions VALUES (NULL, ?, 'Sample', ?, ?, ?)",
            (key, amount, date, status),
        ).lastrowid

    def test_skips_pending_refunds_outliers_and_out_of_window_charges(self):
        self.charge(status="Pending")
        self.charge(amount=100)
        self.charge(amount=-141)
        self.charge(date="2025-02-07")
        self.assertEqual(reconcile.reconcile_bills(self.db), [])

    def test_prefers_closest_date_then_amount_and_advances_one_month(self):
        self.charge(date="2025-01-30")
        self.charge(amount=-120)
        chosen = self.charge(amount=-102)
        match, = reconcile.reconcile_bills(self.db)
        self.assertEqual(match["new_amount"], 102)
        payment = self.db.execute("SELECT * FROM bill_payments").fetchone()
        self.assertEqual(payment["matched_transaction_id"], chosen)
        self.assertEqual(payment["prior_amount"], 100)
        bill = self.db.execute("SELECT * FROM bills").fetchone()
        self.assertEqual(bill["next_due_date"], "2025-02-28")

    def test_same_transaction_cannot_pay_two_bills(self):
        self.db.execute("""
            INSERT INTO bills VALUES (2, 'Second plan', 'EXAMPLE PLAN#2', 'expense',
                                      100, '2025-01-31', 'monthly', 31, 1)
        """)
        self.charge(date="2025-02-06", amount=-140)
        self.assertEqual(len(reconcile.reconcile_bills(self.db)), 1)
        self.assertEqual(reconcile.reconcile_bills(self.db), [])

    def test_loose_match_requires_confirmation_and_respects_dismissal(self):
        candidate = self.charge(key="EXAMPLE SERVICES", date="2025-02-09")
        self.assertEqual(reconcile.reconcile_bills(self.db), [])
        suggestion, = reconcile.suggest_reconciliations(self.db)
        self.assertEqual(suggestion["transaction_id"], candidate)
        self.assertIsNone(self.db.execute("SELECT * FROM bill_payments").fetchone())
        self.db.execute("INSERT INTO dismissed_matches VALUES (1, ?)", (candidate,))
        self.assertEqual(reconcile.suggest_reconciliations(self.db), [])
