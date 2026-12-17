import unittest
from app.security import hash_pin, verify_pin
class SecurityTests(unittest.TestCase):
    def test_pin_round_trip(self):
        record=hash_pin("123456"); self.assertTrue(verify_pin("123456",record)); self.assertFalse(verify_pin("123457",record))
    def test_pin_validation(self):
        for value in ("123","1234567890123","abcd"):
            with self.assertRaises(ValueError): hash_pin(value)
if __name__=="__main__":unittest.main()
