import unittest

from redragon_aio.device import HANDSHAKE, encode_status


class ProtocolTest(unittest.TestCase):
    def test_handshake(self):
        self.assertEqual(HANDSHAKE, bytes.fromhex("020100"))

    def test_status_matches_vendor_app_capture(self):
        # captured from CpuTemp 1.0.4 fed with 57°C / 2345 rpm / 0 / 61°C / 1500 rpm
        self.assertEqual(encode_status(57, 2345, 0, 61, 1500),
                         bytes.fromhex("010a023a0929000002620" "5dc"))

    def test_values_are_clamped(self):
        frame = encode_status(-5, 70000, 1.4, 0.04, 2.6)
        self.assertEqual(frame[2:], bytes.fromhex("0000ffff0001000000" "03"))


if __name__ == "__main__":
    unittest.main()
