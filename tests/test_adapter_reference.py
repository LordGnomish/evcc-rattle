import itertools
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulator"))
from adapter_reference import (ReadExpectation, InvalidTelemetry, decode_read_reply, sma_u32,
    sma_s32, sma_x25_measurement, goe_car_state, goe_power_cw, goe_fw_ascii,
    idm_power_4122, zehnder_link, tesla_soc_tenths_pct)


def fixture(words, tx=7, unit=1, function=4):
    return struct.pack(">HHHBBB", tx, 0, 3 + 2 * len(words), unit, function, 2 * len(words)) + struct.pack(">" + "H" * len(words), *words)


class AdapterTest(unittest.TestCase):
    def test_wire_reply(self):
        exp = ReadExpectation(7, 1, 4, 2)
        good = fixture((5, 32320))  # 360000 centiwatts = 3600 W
        self.assertEqual(goe_power_cw(decode_read_reply(good, exp), approved_max_cw=3000000), 360000)
        for bad in (good[:-1], good + b"x", fixture((5, 32320), tx=6),
                    fixture((5, 32320), unit=2), fixture((5, 32320), function=3),
                    fixture((5,)), fixture((5, 32320), function=0x84),
                    good[:2]+b"\x00\x01"+good[4:]):
            with self.assertRaises(InvalidTelemetry):
                decode_read_reply(bad, exp)
        with self.assertRaises(InvalidTelemetry):
            decode_read_reply(good, ReadExpectation(7, 1, 6, 2))

    def test_sma_missing_never_zero(self):
        self.assertIsNone(sma_u32((65535,65535)))
        self.assertIsNone(sma_s32((32768,0)))
        self.assertEqual(sma_u32((0,0)), 0)
        self.assertEqual(sma_s32((65535,65535)), -1)
        self.assertFalse(sma_x25_measurement((0,12))["available"])
        self.assertFalse(sma_x25_measurement((0,12), exact_profile_confirmed=True)["available"])

    def test_goe_state_and_firmware(self):
        for state in (1,2,3,4):
            self.assertEqual(goe_car_state(state)["connected"], state != 1)
            self.assertFalse(goe_car_state(state)["vehicle_identity_confirmed"])
        for state in (0,5,65535,True):
            with self.assertRaises(InvalidTelemetry):
                goe_car_state(state)
        self.assertEqual(goe_fw_ascii((0x3630,0x2e34)), "60.4")
        with self.assertRaises(InvalidTelemetry):
            goe_fw_ascii((65535,65535))
        with self.assertRaises(InvalidTelemetry):
            goe_power_cw((0xffff,0xffff),approved_max_cw=3000000)

    def test_idm_no_invented_units(self):
        self.assertFalse(idm_power_4122((0x44fa,0))["available"])
        with self.assertRaises(InvalidTelemetry):
            idm_power_4122(())

    def test_zehnder(self):
        for state,fault in itertools.product((0,30,40,50),(False,True)):
            self.assertEqual(zehnder_link(state,fault)["healthy"],state == 0 and not fault)
        with self.assertRaises(InvalidTelemetry):
            zehnder_link(255,False)

    def test_tesla_freshness_and_bounds(self):
        ok=dict(identity_verified=True,observed_at_s=10,now_s=20,max_age_s=20)
        self.assertEqual(tesla_soc_tenths_pct(79.99, **ok),799)
        self.assertEqual(tesla_soc_tenths_pct(100, **ok),1000)
        for bad in (-1,101,True,float("nan"),float("inf"),None,"80"):
            with self.assertRaises(InvalidTelemetry):
                tesla_soc_tenths_pct(bad, **ok)
        for update in ({"identity_verified":False},{"observed_at_s":21},{"now_s":31}):
            with self.assertRaises(InvalidTelemetry):
                tesla_soc_tenths_pct(80, **(ok|update))

if __name__ == "__main__":
    unittest.main()
